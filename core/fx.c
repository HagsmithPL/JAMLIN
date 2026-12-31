/* SPDX-License-Identifier: MIT
 * Native stereo/mono offline effects. Pendel algorithms retain MPL notices.
 * One graph node per invocation; orchestration can route, mix and chain raw files. */
#define _POSIX_C_SOURCE 200809L
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <complex.h>
#include "donors/pendel/pd_effects.h"
#include "donors/pendel/pd_modules.h"
#define FS 44100
#define TAU 6.2831853071795864769
#define MAX_FRAMES (FS*600u)
typedef struct {const char *id;const PendelDSP*dsp;} PdEntry;
static const PdEntry pd[]={{"gain",&PD_FX_GAIN},{"drive",&PD_FX_DRIVE},{"filter",&PD_FX_FILTER},{"delay",&PD_FX_DELAY},{"fuzz",&PD_FX_FUZZ},{"autowah",&PD_FX_WAH},{"crush",&PD_FX_CRUSH},{"flanger",&PD_FX_FLANGER},{"phaser",&PD_FX_PHASER},{"tremolo",&PD_FX_TREMOLO},{"wobble",&PD_FX_WOBBLE},{"noise",&PD_FX_NOISE},{"pitch",&PD_FX_PITCH},{"room",&PD_FX_ROOM},{"amp",&PD_FX_AMP}};
static const char *const extra[]={"pan","eq","filter_models","dynamics","multiband","chorus","stereo_delay","reverb","convolve","frequency_shift","stretch","ring","vocoder","granular_delay","stutter","tape","spectral","resonator","spatial","master","shaper","psx_color","transient","rotary","tune","formant","deess","gate","limiter","utility","shelving","exciter","balance","tilt","crossover","multicomp","filter24","dither","bbd","binaural","spaceverb","spectral_morph","lpc","true_limit"};
enum {PAN,EQ,FILTER,DYN,MULTI,CHORUS,STDELAY,REVERB,CONVOLVE,SHIFT,STRETCH,RING,VOCODER,GRAIN,STUTTER,TAPE,SPECTRAL,RESO,SPATIAL,MASTER,SHAPER,PSX,TRANSIENT,ROTARY,TUNE,FORMANT,DEESS,GATE,LIMITER,UTILITY,SHELVING,EXCITER,BALANCE,TILT,CROSSOVER,MULTICOMP,FILTER24,DITHER,BBD,BINAURAL,SPACEVERB,MORPH,LPC,TRUE_LIMIT};
typedef struct{float *v;size_t n;int ch;} Audio;
static void fail(const char*s){fprintf(stderr,"error: %s\n",s);exit(1);}
static void *alloc(size_t n,size_t s){if(s&&n>SIZE_MAX/s)fail("alloc overflow");void*p=calloc(n,s);if(!p)fail("allocation failed");return p;}
static float lim(float x,float lo,float hi){return fmaxf(lo,fminf(hi,x));}
static float sample(Audio a,int64_t i,int c){return i<0||(uint64_t)i>=a.n?0:a.v[(size_t)i*a.ch+(c%a.ch)];}
static float interp(Audio a,double i,int c){int64_t k=(int64_t)floor(i);float f=(float)(i-k);return sample(a,k,c)*(1-f)+sample(a,k+1,c)*f;}
static uint32_t rnd=1234567;static float noise(void){rnd^=rnd<<13;rnd^=rnd>>17;rnd^=rnd<<5;return (float)(rnd>>8)/8388608.f-1;}
static Audio read_raw(const char*p,int ch){FILE*f=fopen(p,"rb");if(!f)fail("cannot open input");if(fseek(f,0,SEEK_END))fail("seek");long n=ftell(f);if(n<=0||n%(ch*4)||n/(ch*4)>MAX_FRAMES)fail("raw file length out of bounds");rewind(f);Audio a={alloc((size_t)n/4,sizeof(float)),(size_t)n/(ch*4),ch};
 for(size_t i=0;i<a.n*ch;i++){unsigned char b[4];if(fread(b,1,4,f)!=4)fail("read");uint32_t u=(uint32_t)b[0]|(uint32_t)b[1]<<8|(uint32_t)b[2]<<16|(uint32_t)b[3]<<24;a.v[i]=lim((int32_t)u/32768.f,-16,16);}fclose(f);return a;}
static void write_raw(Audio a,const char*p){FILE*f=fopen(p,"wb");if(!f)fail("cannot open output");for(size_t i=0;i<a.n*a.ch;i++){if(!isfinite(a.v[i]))fail("nonfinite output");int32_t q=(int32_t)lrintf(lim(a.v[i],-64,64)*32768.f);uint32_t u=(uint32_t)q;unsigned char b[4]={u,u>>8,u>>16,u>>24};if(fwrite(b,1,4,f)!=4)fail("write");}if(fclose(f))fail("close");}
static void stats(Audio a){double sq=0,cross=0,ll=0,rr=0,peak=0,over=0,prev=0;size_t nz=0;for(size_t i=0;i<a.n;i++){for(int c=0;c<a.ch;c++){float x=a.v[i*a.ch+c];sq+=(double)x*x;peak=fmax(peak,fabs(x));if(x!=0)nz++;if(i>1&&i+1<a.n){float y0=sample(a,i-2,c),y1=sample(a,i-1,c),y2=x,y3=sample(a,i+1,c);for(int j=0;j<4;j++){float t=j*.25f;float y=.5f*((2*y1)+(-y0+y2)*t+(2*y0-5*y1+4*y2-y3)*t*t+(-y0+3*y1-3*y2+y3)*t*t*t);over=fmax(over,fabs(y));}}}if(a.ch==2){double l=a.v[2*i],r=a.v[2*i+1];ll+=l*l;rr+=r*r;cross+=l*r;}prev=0;} (void)prev;
 printf("{\"frames\":%zu,\"channels\":%d,\"sample_rate\":%d,\"peak_fs\":%.9g,\"rms_fs\":%.9g,\"interpolated_peak_estimate_fs\":%.9g,\"correlation\":%.9g,\"nonzero_samples\":%zu}\n",a.n,a.ch,FS,peak,sqrt(sq/(a.n*a.ch)),fmax(peak,over),ll*rr>0?cross/sqrt(ll*rr):0,nz);}
#include "fx_control.c"
static void pendel(Audio a,const PendelDSP*d,const int *p,int count,int tempo){for(int c=0;c<a.ch;c++){size_t mem=d->mem_size?d->mem_size(FS):0;void*state=alloc(1,d->state_size),*m=mem?alloc(1,mem):NULL;d->init(state,m,FS);
 d->set_param(state,PD_HOST_TEMPO,tempo);for(int i=0;i<count;i++)d->set_param(state,(unsigned)i,p[i]);int32_t b[PD_BLOCK];for(size_t off=0;off<a.n;off+=PD_BLOCK){unsigned n=(unsigned)fmin((double)(a.n-off),PD_BLOCK);
  if(automation_mask)for(int j=0;j<count;j++)if(automation_mask&(1u<<j))d->set_param(state,j,(int)lrintf(auto_raw(j,off,p[j])));
  for(unsigned i=0;i<n;i++)b[i]=(int32_t)lrintf(lim(a.v[(off+i)*a.ch+c],-1.95f,1.95f)*32768.f);
  d->process(state,b,b,n);for(unsigned i=0;i<n;i++)a.v[(off+i)*a.ch+c]=b[i]/32768.f;
 }free(m);free(state);}}
static void fft(float complex *a,size_t n,int inv){for(size_t i=1,j=0;i<n;i++){size_t b=n>>1;for(;j&b;b>>=1)j^=b;j^=b;if(i<j){float complex x=a[i];a[i]=a[j];a[j]=x;}}
 for(size_t len=2;len<=n;len*=2){float angle=(inv?1:-1)*(float)TAU/len;float complex w0=cosf(angle)+I*sinf(angle);
  for(size_t i=0;i<n;i+=len){float complex w=1;for(size_t j=0;j<len/2;j++){float complex u=a[i+j],v=w*a[i+j+len/2];a[i+j]=u+v;a[i+j+len/2]=u-v;w*=w0;}}}
 if(inv)for(size_t i=0;i<n;i++)a[i]/=(float)n;}
static Audio new_audio(size_t n,int ch){if(!n||n>MAX_FRAMES)fail("output too long");return (Audio){alloc(n*ch,sizeof(float)),n,ch};}
#include "pitchfx.c"
#include "audio_ops.c"
#include "fx6.c"
static Audio spectral(Audio a,Audio side,float mode,float amt){float mode0=mode,amt0=amt;const size_t n=1024,hop=256;Audio o=new_audio(a.n,a.ch);float *weight=alloc(a.n,sizeof(float));float complex *x=alloc(n,sizeof(*x)),*y=alloc(n,sizeof(*y));float *freeze=alloc(n,sizeof(float));
 for(int c=0;c<a.ch;c++){memset(freeze,0,n*sizeof(float));for(int64_t start=-(int64_t)(n-hop);start<(int64_t)a.n;start+=(int64_t)hop){mode=auto_norm(0,start<0?0:start,mode0);amt=auto_norm(3,start<0?0:start,amt0);for(size_t j=0;j<n;j++){float w=.5f-.5f*cosf((float)TAU*j/n);x[j]=sample(a,start+(int64_t)j,c)*w;if(side.v)y[j]=sample(side,start+(int64_t)j,c)*w;}fft(x,n,0);if(side.v)fft(y,n,0);
   for(size_t j=0;j<=n/2;j++){float m=cabsf(x[j]),phase=cargf(x[j]),target=m;if(side.v){float env=0;int count=0;for(int k=-3;k<=3;k++){int q=(int)j+k;if(q>=0&&q<=(int)n/2){env+=cabsf(y[q]);count++;}}target=env/fmaxf(1,count);}
    else if(mode<.5f){if(start<0||start==0)freeze[j]=m;target=freeze[j];}
    else{float l=j?cabsf(x[j-1]):m,r=j<n/2?cabsf(x[j+1]):m;target=(l+m+r)/3;}
    float t=m+(target-m)*amt;float complex z=t*(cosf(phase)+I*sinf(phase));if(!j||j==n/2)z=crealf(z);x[j]=z;if(j&&j<n/2)x[n-j]=conjf(z);}
   fft(x,n,1);for(size_t j=0;j<n;j++){int64_t f=start+j;if(f>=0&&(uint64_t)f<a.n){float w=.5f-.5f*cosf((float)TAU*j/n);o.v[f*a.ch+c]+=crealf(x[j])*w;if(c==0)weight[f]+=w*w;}}}}
 for(size_t i=0;i<a.n;i++)for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]/=fmaxf(.001f,weight[i]);free(weight);free(x);free(y);free(freeze);free(a.v);return o;}
static Audio convolution(Audio a,Audio ir,float mix){if(!ir.v)fail("convolve needs side/IR raw file");if(ir.n>FS*4)fail("IR maximum four seconds");size_t n=1;while(n<ir.n+2048)n*=2;size_t hop=n-ir.n+1;Audio o=new_audio(a.n,a.ch);float complex *f=alloc(n,sizeof(*f)),*g=alloc(n,sizeof(*g));
 for(int c=0;c<a.ch;c++){for(size_t j=0;j<n;j++)g[j]=j<ir.n?sample(ir,j,c):0;fft(g,n,0);
  for(size_t off=0;off<a.n;off+=hop){for(size_t j=0;j<n;j++)f[j]=j<hop?sample(a,off+j,c):0;fft(f,n,0);for(size_t j=0;j<n;j++)f[j]*=g[j];fft(f,n,1);for(size_t j=0;j<n&&off+j<a.n;j++)o.v[(off+j)*a.ch+c]+=crealf(f[j]);}}
 for(size_t j=0;j<a.n*a.ch;j++){float w=auto_norm(3,j/a.ch,mix);o.v[j]=(1-w)*a.v[j]+w*o.v[j];}free(f);free(g);free(a.v);return o;}
/* Windowed overlap-add stretch; scales duration without resampling the grains. */
static Audio stretch(Audio a,float ratio){size_t nout=(size_t)fmax(1,round(a.n*ratio));Audio o=new_audio(nout,a.ch);float *weights=alloc(nout,sizeof(float));int n=1024,hop=256;for(int64_t out=-768;out<(int64_t)nout;out+=hop){int64_t in=(int64_t)llround(out/ratio);
 for(int j=0;j<n;j++){int64_t k=out+j;if(k<0||(uint64_t)k>=nout)continue;float w=.5f-.5f*cosf((float)TAU*j/n);weights[k]+=w;for(int c=0;c<a.ch;c++)o.v[k*a.ch+c]+=w*sample(a,in+j,c);}}
 for(size_t i=0;i<nout;i++)for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]/=fmaxf(.001f,weights[i]);free(weights);free(a.v);return o;}
#define NSPU 9
#define FX_RV_LEN 32768
#define EFX_SPU_NREG 30
typedef struct {int32_t a[30];float viir,vwall,vapf1,vapf2,vcomb[4],in[128],up[2][64],out[2][2],tl,th,tr,thr;
 uint32_t base;int32_t clear,quiet;uint8_t ip,up_w,phase,mode;} efx_spu_t;
#define fm_fabsf fabsf
#define fm_clampf lim
#include "donors/psx/psxrev.h"
static Audio psx_process(Audio a,float p,float q,float r,float mix){
 float base[4]={p,q,r,mix};unsigned mode=1+(unsigned)fminf(8,p*9);spu_t *s=alloc(1,sizeof(*s));int16_t *line=alloc(FX_RV_LEN,sizeof(*line));
 spu_reset(s,(int)mode);spu_derive(s,(int)mode,1+3*q,r,.2f);
 for(size_t i=0;i<a.n;i++){
  if(automation_mask&&!(i%32)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);mix=auto_norm(3,i,base[3]);unsigned next=1+(unsigned)fminf(8,p*9);if(next!=mode){mode=next;spu_reset(s,(int)mode);memset(line,0,FX_RV_LEN*sizeof(*line));}spu_derive(s,(int)mode,1+3*q,r,.2f);}
  float x=(sample(a,i,0)+sample(a,i,a.ch==2?1:0))*.5f;s->in[s->ip]=s->in[s->ip+64]=x;s->ip=(s->ip+1)&63;
  if(!(i&1)){float lo,ro;spu_tick(s,line,FX_RV_LEN,-spu_decimate(s),&lo,&ro);
   unsigned w=s->up_w;s->up[0][w]=s->up[0][w+32]=lo;s->up[1][w]=s->up[1][w+32]=ro;s->up_w=(w+1)&31;
   spu_interp(s->up[0],s->up_w,&s->out[0][0],&s->out[0][1]);spu_interp(s->up[1],s->up_w,&s->out[1][0],&s->out[1][1]);}
  for(int c=0;c<a.ch;c++)a.v[i*a.ch+c]=(1-mix)*a.v[i*a.ch+c]-mix*s->out[c][i&1]*SPU_GAIN[mode-1];
 }
 free(s);free(line);return a;
}
static Audio granular_delay(Audio a,float p,float q,float r,float mix){
 float base[4]={p,q,r,mix};Audio o=new_audio(a.n,a.ch);int n=256+(int)(q*8192),hop=n/4;double lag=FS*(.06+.9*p);
 for(size_t i=0;i<a.n;i++){
  if(automation_mask&&!(i%32)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);mix=auto_norm(3,i,base[3]);n=256+(int)(q*8192);hop=n/4;lag=FS*(.06+.9*p);}
  int64_t t=(int64_t)i;for(int c=0;c<a.ch;c++){float wet=0,ws=0;
   for(int g=0;g<4;g++){int64_t start=(t/hop-g)*hop;int age=(int)(t-start);if(age<0||age>=n)continue;float w=.5f-.5f*cosf((float)TAU*age/n);
    double origin=(r>.85f?(double)fmin(start,a.n*.25):(double)start)-lag;
    double read=origin+(r>.5f?-age:age);wet+=interp(a,read,c)*w;ws+=w;}
   o.v[i*a.ch+c]=(1-mix)*a.v[i*a.ch+c]+mix*wet/fmaxf(ws,.001f);
  }
 }
 free(a.v);return o;
}
static Audio process(Audio a,int id,float p,float q,float r,float m,Audio side){
 if(id==SPACEVERB)return spaceverb(a,p,q,r,m);if(id==MORPH)return spectral_morph(a,side,p,q,r,m);if(id==LPC)return lpc_voice(a,side,p,q,r,m);if(id==TRUE_LIMIT)return true_limit(a,p,q,r,m);if(id>=BALANCE)return fx6_simple(a,id,p,q,r,m);
 if(id==TUNE)return tune(a,p,q,r,m);if(id==FORMANT)return formant(a,p,q,r,m);
 if(id==GRAIN)return granular_delay(a,p,q,r,m);
 if(id==PSX)return psx_process(a,p,q,r,m);
 if(id==CONVOLVE)return convolution(a,side,m);if(id==STRETCH)return stretch(a,.5f+1.5f*p);
 if(id==SPECTRAL||id==VOCODER){if(id==VOCODER&&!side.v)fail("vocoder needs modulator raw file");return spectral(a,side,p,m);}
 Audio o=new_audio(a.n,a.ch);float state[2][16]={{0}},det[2]={0},gain[2]={1,1};
 size_t delay_n=FS*2;float *dline=NULL;
 if(id==CHORUS||id==STDELAY||id==REVERB||id==GRAIN||id==TAPE||id==RESO||id==PSX||id==ROTARY||id==SPATIAL)dline=alloc(delay_n*a.ch,sizeof(float));
 float coeff=1-expf((float)-TAU*(40+11000*p*p)/FS),coef2=1-expf((float)-TAU*(500+5000*q)/FS);float threshold=.02f+.88f*p;
 float base[4]={p,q,r,m},ringphase=0,lfo=0;size_t count=0;
 for(size_t i=0;i<a.n;i++){
  if(automation_mask&&!(i%32)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);m=auto_norm(3,i,base[3]);coeff=1-expf((float)-TAU*(40+11000*p*p)/FS);coef2=1-expf((float)-TAU*(500+5000*q)/FS);threshold=.02f+.88f*p;}
  if(automation_mask){lfo+=(float)TAU*(.1f+5*q)/FS;if(lfo>TAU)lfo-=TAU;}
  float lr[2]={sample(a,i,0),sample(a,i,a.ch==2?1:0)},ys[2]={0};float key=side.v?fabsf(sample(side,i,0)):fmaxf(fabsf(lr[0]),fabsf(lr[1]));
  ringphase+=((float)TAU*(5+995*p))/FS;if(ringphase>TAU)ringphase-=TAU;
  for(int c=0;c<a.ch;c++){float x=lr[c],y=x,*z=state[c];float mod=automation_mask?sinf(lfo+c*(float)TAU*.25f):sinf((float)(TAU*((double)i/FS*(.1+5*q)+c*.25)));size_t w=i%delay_n;
   switch(id){
    case PAN:if(a.ch==2){float mid=(lr[0]+lr[1])*.5f,sd=(lr[0]-lr[1])*.5f*(2*q);float pan=c?sinf(p*TAU*.25f):cosf(p*TAU*.25f);y=(mid+(c?-sd:sd))*pan*1.4142f;}else y=x*(.001f+2*p);break;
    case EQ:{/* RBJ peaking parametric EQ: p cutoff, q gain -12..12 dB, r Q .2..12 */
     float omega=(float)TAU*(25*powf(700,p))/FS,A=powf(10,(q*24-12)/40),alpha=sinf(omega)/(2*(.2f+11.8f*r)),a0=1+alpha/A;
     float b0=(1+alpha*A)/a0,b1=-2*cosf(omega)/a0,b2=(1-alpha*A)/a0,a1=b1,a2=(1-alpha/A)/a0;
     y=b0*x+z[0];z[0]=b1*x-a1*y+z[1];z[1]=b2*x-a2*y;break;}
    case FILTER:{float mode=floorf(q*7.999f);float f=coeff,fb=r*.94f;z[0]+=f*(x-z[0]-fb*(z[0]-z[1]));z[1]+=f*(z[0]-z[1]);float low=z[0],hi=x-low,bp=z[0]-z[1];if(mode==1)y=hi;else if(mode==2)y=bp*2;else if(mode==3)y=x-bp*2;else if(mode==4)y=x+bp*2*r;else if(mode>=5){float t=tanhf(x-(mode==5?2.8f:3.1f)*r*z[5]);for(int j=2;j<6;j++){z[j]+=f*(tanhf(t)-tanhf(z[j]));t=z[j];}y=t;}else y=low;break;}
    case DYN:{float a1=key>det[c]?.08f:.001f;det[c]+=a1*(key-det[c]);float g=det[c]>threshold?powf(threshold/fmaxf(.00001f,det[c]),q):1;if(r>.75f&&det[c]<threshold*.25f)g=.1f;gain[c]+=.03f*(g-gain[c]);y=x*gain[c];break;}
    case MULTI:{z[0]+=coeff*(x-z[0]);z[1]+=coef2*(x-z[1]);float low=z[0],med=z[1]-z[0],high=x-z[1];y=tanhf(low*(1+2*q))/(1+q)+tanhf(med*(1+3*r))/(1+r)+high/(1+fabsf(high)*4*r);break;}
    case CHORUS:case STDELAY:case REVERB:case GRAIN:case TAPE:case RESO:case PSX:case ROTARY:case SPATIAL:{
      float delay=0,feedback=0;switch(id){
       case CHORUS:delay=(.009f+.025f*p+mod*.005f)*FS;feedback=.15f*r;break;
       case STDELAY:delay=(.015f+.96f*p)*FS*(c?1.25f:1.f);feedback=r*.92f;break;
       case REVERB:delay=(.037f+.17f*p+.016f*c)*FS;feedback=.35f+.58f*r;break;
       case GRAIN:delay=(.03f+.45f*p+.015f*sinf((float)i*.00073f))*FS;feedback=.8f*r;break;
       case TAPE:delay=(.012f+.004f*mod+.003f*sinf((float)i*.008f))*FS;feedback=.05f;break;
       case RESO:delay=(float)FS/(55+880*p);feedback=.85f+.145f*r;break;
       case PSX:delay=(.026f+.12f*p)*FS;feedback=.8f*r;break;
       case ROTARY:delay=(.005f+.002f*mod)*FS;break;
       case SPATIAL:delay=(.001f*p*(c?1:0)+.0001f)*FS;break;
      }delay=lim(delay,1,delay_n-2);float rp=(float)w-delay;if(rp<0)rp+=delay_n;size_t k=(size_t)rp;float f=rp-k;int rc=id==STDELAY&&a.ch==2?1-c:c;
      float wet=dline[k*a.ch+rc]*(1-f)+dline[((k+1)%delay_n)*a.ch+rc]*f;
      if(id==REVERB){for(int j=1;j<4;j++){size_t kk=(w+delay_n-(size_t)(delay*(1+j*.29f)))%delay_n;wet+=dline[kk*a.ch+rc]*(.22f/j);}wet*=.82f;}
      if(id==TAPE)wet=tanhf(wet*1.5f)+noise()*.008f*r;
      if(id==PSX)wet=roundf(wet*1024)/1024;
      if(id==ROTARY)wet*=.75f+.25f*mod;
      dline[w*a.ch+c]=lim(x+wet*feedback,-4,4);y=wet;break;}
    case SHIFT:{float hil=0;for(int k=1;k<=63;k+=2){float h=2.f/(3.14159265f*k)*(.5f+.5f*cosf((float)3.14159265*k/64));hil+=h*(sample(a,(int64_t)i-k,c)-sample(a,(int64_t)i+k,c));}y=x*cosf(ringphase)-hil*sinf(ringphase);break;}
    case RING:y=x*sinf(ringphase);break;
    case STUTTER:{size_t seg=(size_t)(FS*(.02f+.45f*p)),start=(i/(seg*4))*(seg*4),rel=(i-start)%seg;size_t ix=start+(r>.5f?seg-1-rel:rel);y=sample(a,ix,c)*(q>.5f&&((i-start)/seg)%2?0:1);break;}
    case MASTER: y=tanhf(x*(1+2*q))/(1+q);break;
    case SHAPER:if(q<.33f)y=lim(x*(1+20*p),-1,1);else if(q<.66f)y=tanhf(x*(1+20*p));else y=2*fabsf(fmodf(fabsf(x)*(1+8*p),2)-1)-1;break;
    case DEESS:{/* sidechain detector of high-pass component, bounded reduction */
     float f=1-expf((float)-TAU*(2000+6500*p)/FS);z[0]+=f*(x-z[0]);float hi=x-z[0],e=fabsf(hi);z[1]+=(e>z[1]?.04f:.002f)*(e-z[1]);float g=1-r*lim((z[1]-(.005f+.2f*q))*15,0,1);y=z[0]+hi*g;break;}
    case GATE:{float e=key;det[c]+=(e>det[c]?.1f:.002f)*(e-det[c]);float t=.001f+.25f*p*p;float dest=det[c]>t?1:powf(10,-3*q);gain[c]+=(dest>gain[c]?.12f:(.0001f+.01f*(1-r)))*(dest-gain[c]);y=x*gain[c];break;}
    case LIMITER:{float t=.05f+.94f*p;float peak=fmaxf(fabsf(lr[0]),fabsf(lr[1]))*(1+7*q);float g=peak>t?t/peak:1;gain[c]=g<gain[c]?g:gain[c]+(.00003f+.005f*(1-r))*(g-gain[c]);y=lim(x*(1+7*q)*gain[c],-t,t);break;}
    case UTILITY:{int mode=(int)fminf(4,p*5);if(mode==0)y=x*(q*2);else if(mode==1){z[0]+= .00285f*(x-z[0]);y=x-z[0];}else if(mode==2)y=(lr[0]+lr[1])*.5f;else if(mode==3)y=(lr[0]+lr[1])*.5f+(c?-1:1)*(lr[0]-lr[1])*.5f*q*2;else y=c? -x:x;break;}
    case SHELVING:{float f=1-expf((float)-TAU*(30+10000*p*p)/FS);z[0]+=f*(x-z[0]);float g=powf(10,(q*24-12)/20);y=r<.5f?x+(g-1)*z[0]:x+(g-1)*(x-z[0]);break;}
    case EXCITER:{float f=1-expf((float)-TAU*(500+7500*p)/FS);z[0]+=f*(x-z[0]);float hi=x-z[0];y=x+q*(tanhf(hi*(1+20*r))-hi);break;}
    case TRANSIENT:{float e=fabsf(x);z[0]+=.2f*(e-z[0]);z[1]+=.002f*(e-z[1]);y=x*lim(1+8*(z[0]-z[1])*(p-.5f),0,3);break;}
   }
   ys[c]=(1-m)*x+m*y;
  }
  for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=ys[c];count++;
 }
 (void)count;
 if(id==MASTER){float peak=0;for(size_t i=0;i<o.n*o.ch;i++)peak=fmaxf(peak,fabsf(o.v[i]));float g=peak>0?fminf(4,(.5f+.39f*r)/peak):1;for(size_t i=0;i<o.n*o.ch;i++)o.v[i]*=g;}
 free(dline);free(a.v);return o;
}
static unsigned effect_mask(int i){
 switch(i){case PAN:return 11;case STDELAY:case REVERB:case RESO:return 13;case SHIFT:case RING:case SPATIAL:case TRANSIENT:return 9;
 case TAPE:return 14;case ROTARY:return 10;case CONVOLVE:case VOCODER:return 8;case SPECTRAL:return 9;case STRETCH:return 0;case MASTER:return 10;case SHAPER:return 11;case UTILITY:return 11;default:return 15;}
}
static void describe(void){printf("{\"sample_rate\":%d,\"effects\":[",FS);int first=1;for(size_t i=0;i<sizeof(pd)/sizeof(pd[0]);i++){printf("%s{\"id\":\"%s\",\"source\":\"pendel\",\"params\":[",first?"":",",pd[i].id);first=0;for(unsigned j=0;j<pd[i].dsp->num_params;j++)printf("%s\"%s\"",j?",":"",pd[i].dsp->param_names[j]);printf("],\"range\":[0,32767],\"automation_mask\":%u}",(1u<<pd[i].dsp->num_params)-1);}
 for(size_t i=0;i<sizeof(extra)/sizeof(extra[0]);i++)printf(",{\"id\":\"%s\",\"source\":\"%s\",\"params\":[\"p\",\"q\",\"r\",\"mix\"],\"range\":[0,32767],\"automation_mask\":%u}",extra[i],i==PSX?"loom-mit-adapter":"original",effect_mask(i));puts("]}");}
#include "studio.c"
int main(int ac,char**av){if(ac>1&&studio_cli(ac,av))return 0;if(ac>1&&audio_cli(ac,av))return 0;if(ac==2&&!strcmp(av[1],"--describe")){describe();return 0;}if(ac<5)fail("fx: id channels input.raw output.raw [p...] [--side raw]");int ch=atoi(av[2]);if(ch!=1&&ch!=2)fail("channels");Audio a=read_raw(av[3],ch),side={0};int pars[16],count=0,tempo=120;const char*target_path=NULL;
 for(int j=5;j<ac;j++){if(!strcmp(av[j],"--automation")){if(j+1>=ac)fail("automation path");read_automation(av[++j],a.n);continue;}if(!strcmp(av[j],"--targets")){if(j+1>=ac)fail("target path");target_path=av[++j];continue;}if(!strcmp(av[j],"--scale")){if(j+1>=ac)fail("scale mask");char*end;long v=strtol(av[++j],&end,10);if(*end||v<1||v>4095)fail("scale mask");scale_mask=(unsigned)v;continue;}if(!strcmp(av[j],"--tempo")){if(j+1>=ac)fail("tempo");tempo=atoi(av[++j]);if(tempo<20||tempo>255)fail("tempo range");continue;}if(!strcmp(av[j],"--side")){if(j+1>=ac)fail("side path");side=read_raw(av[++j],ch);continue;}char*end;long p=strtol(av[j],&end,10);if(*end||p<0||p>32767||count==16)fail("parameter range/count");pars[count++]=(int)p;}
 int found=0;for(size_t i=0;i<sizeof(pd)/sizeof(pd[0]);i++)if(!strcmp(av[1],pd[i].id)){if(count>(int)pd[i].dsp->num_params)fail("too many params");check_auto((1u<<count)-1);if(target_path||scale_mask!=4095)fail("targets only for tune");pendel(a,pd[i].dsp,pars,count,tempo);found=1;break;}
 if(!found)for(size_t i=0;i<sizeof(extra)/sizeof(extra[0]);i++)if(!strcmp(av[1],extra[i])){if(count>4)fail("too many params");if(i==TUNE||i==LPC){if(i==LPC&&scale_mask!=4095)fail("scale only for tune");if(target_path)read_targets(target_path,a.n);}else if(target_path||scale_mask!=4095)fail("targets only for tune");check_auto(effect_mask(i));float p[4]={.5f,.5f,.5f,1};if(i==TUNE){p[0]=0;p[1]=1;p[2]=.12f;}for(int j=0;j<count;j++)p[j]=pars[j]/32767.f;a=process(a,i,p[0],p[1],p[2],p[3],side);found=1;break;}
 if(!found)fail("unknown effect");write_raw(a,av[4]);stats(a);free(a.v);free(side.v);for(int j=0;j<16;j++)free(lanes[j].v);return 0;}
